private import ScalarValues::*;

package RedundantWorkflow {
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

        first validateRequest then decide validityDecision;
            if isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        first processPayment then join parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then decide notificationDecision;
            if isValid then notifyCustomer;
            else notifyCustomer;

        first notifyCustomer then done;
    }
}
