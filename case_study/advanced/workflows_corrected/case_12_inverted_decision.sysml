private import ScalarValues::*;

package InvertedWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action receiveRequest;
        action validateRequest;
        action rejectRequest;
        action processPayment;
        action arrangeShipment;
        action notifyCustomer;

        first start then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if isValid then rejectRequest;
            else parallelFork;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        join parallelJoin;
        first processPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
